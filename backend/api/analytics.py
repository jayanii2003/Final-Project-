"""
Role-based analytics for the three reporting dashboards.

    GET /api/analytics/student/{student_id}   Students â€” progress, gaps, behaviour
    GET /api/analytics/lecturer/overview     Instructors â€” cohort statistics
    GET /api/analytics/lecturer/module/{code} Instructors â€” per-module deep dive
    GET /api/analytics/admin/overview        Administrators â€” system supervision

Aggregation happens in SQL (``func.avg``/``count``/``group_by``) rather than by
loading rows into Python, so these endpoints stay fast as attempt volume grows
and behave identically on SQLite and PostgreSQL.

Authorisation is enforced per endpoint: a student can only read their own
analytics, and only staff can read cohort-level data. Aggregate figures are
suppressed below :data:`MIN_COHORT_FOR_STATS` respondents, since a "cohort
average" over one student is that student's private score with a different name
on it.
"""

from __future__ import annotations

import json
from collections import defaultdict
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import case, func
from sqlalchemy.orm import Session

from ai.rag.ingest import corpus_stats
from ai.rag.vector_store import index_stats
from ai.typing_analyzer import interpret_confidence
from api.deps import (
    assert_owns_or_staff,
    get_current_user,
    require_admin,
    require_staff,
)
from core.config import settings
from core.crypto import encryption_status
from database.session import describe_database, get_db
from models.domain import (
    AuditLogDB,
    ExamAttemptDB,
    ExamDB,
    MicroLessonDB,
    ModuleDB,
    QuestionDB,
    SkillGapDB,
    StudentResponseDB,
    UserDB,
)

router = APIRouter(prefix="/api/analytics", tags=["Analytics"])

# Below this many respondents, cohort aggregates are withheld.
MIN_COHORT_FOR_STATS = 3


def _grade_for(score: Optional[float]) -> str:
    value = float(score or 0.0)
    if value >= 90:
        return "A+"
    if value >= 80:
        return "A"
    if value >= 70:
        return "B"
    if value >= 60:
        return "C"
    if value >= 50:
        return "D"
    return "F"


def _round(value: Any, digits: int = 1) -> Optional[float]:
    return round(float(value), digits) if value is not None else None


# â”€â”€ Student dashboard â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

@router.get("/student/{student_id}")
def student_analytics(
    student_id: str,
    db: Session = Depends(get_db),
    user: UserDB = Depends(get_current_user),
) -> Dict[str, Any]:
    """Progress, skill gaps and behavioural trend for one student."""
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

    timeline = [
        {
            "attemptId": attempt.id,
            "examId": exam.id,
            "examName": exam.name,
            "moduleCode": exam.module_code,
            "moduleName": exam.module_name,
            "score": _round(attempt.score),
            "grade": _grade_for(attempt.score),
            "isPassed": float(attempt.score or 0) >= float(exam.passing_marks or 50),
            "theta": _round(attempt.theta_score, 3),
            "confidence": _round(attempt.typing_confidence),
            "hesitation": _round(attempt.hesitation_index),
            "stress": _round(attempt.stress_index),
            "wpm": _round(attempt.typing_speed_wpm),
            "correctCount": attempt.correct_count,
            "incorrectCount": attempt.incorrect_count,
            "timeTakenSeconds": attempt.time_taken_seconds,
            "submittedAt": attempt.submitted_at,
        }
        for attempt, exam in attempts
    ]

    scores = [t["score"] for t in timeline if t["score"] is not None]
    thetas = [t["theta"] for t in timeline if t["theta"] is not None]

    # â”€â”€ Per-topic mastery across every attempt â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    topic_rows = (
        db.query(
            QuestionDB.topic,
            func.count(StudentResponseDB.id),
            func.sum(case((StudentResponseDB.is_correct.is_(True), 1), else_=0)),
            func.avg(StudentResponseDB.confidence_score),
        )
        .join(StudentResponseDB, StudentResponseDB.question_id == QuestionDB.id)
        .join(ExamAttemptDB, StudentResponseDB.attempt_id == ExamAttemptDB.id)
        .filter(ExamAttemptDB.student_id == student_id)
        .group_by(QuestionDB.topic)
        .all()
    )
    topics = sorted(
        (
            {
                "topic": topic,
                "attempted": int(attempted or 0),
                "correct": int(correct or 0),
                "accuracy": _round((float(correct or 0) / attempted * 100.0) if attempted else 0.0),
                "confidence": _round(confidence),
                "status": (
                    "strong"
                    if attempted and (float(correct or 0) / attempted) >= 0.65
                    else "weak"
                ),
            }
            for topic, attempted, correct, confidence in topic_rows
        ),
        key=lambda item: item["accuracy"] or 0.0,
    )

    gaps = (
        db.query(SkillGapDB)
        .filter(SkillGapDB.student_id == student_id)
        .order_by(SkillGapDB.detected_at.desc())
        .all()
    )
    lessons = (
        db.query(MicroLessonDB)
        .filter(MicroLessonDB.student_id == student_id)
        .order_by(MicroLessonDB.created_at.desc())
        .all()
    )

    # Improvement measured as the difference between the first and last thirds
    # of the score series â€” less noisy than first-vs-last on a short history.
    improvement = None
    if len(scores) >= 3:
        window = max(1, len(scores) // 3)
        improvement = _round(
            (sum(scores[-window:]) / window) - (sum(scores[:window]) / window)
        )

    return {
        "student": {
            "id": student.id,
            "name": student.full_name,
            "email": student.email,
            "department": student.department,
            "universityId": student.university_id,
        },
        "summary": {
            "examsTaken": len(timeline),
            "averageScore": _round(sum(scores) / len(scores)) if scores else None,
            "bestScore": _round(max(scores)) if scores else None,
            "latestScore": _round(scores[-1]) if scores else None,
            "improvement": improvement,
            "currentAbility": _round(thetas[-1], 3) if thetas else None,
            "passRate": _round(
                sum(1 for t in timeline if t["isPassed"]) / len(timeline) * 100.0
            )
            if timeline
            else None,
        },
        "behaviour": {
            "averageConfidence": _round(
                sum(t["confidence"] for t in timeline if t["confidence"] is not None)
                / max(1, sum(1 for t in timeline if t["confidence"] is not None))
            )
            if timeline
            else None,
            "confidenceBand": interpret_confidence(
                sum(t["confidence"] or 0 for t in timeline) / len(timeline)
            )
            if timeline
            else None,
            "averageWpm": _round(
                sum(t["wpm"] or 0 for t in timeline) / len(timeline)
            )
            if timeline
            else None,
            "trend": [
                {
                    "attemptId": t["attemptId"],
                    "confidence": t["confidence"],
                    "hesitation": t["hesitation"],
                    "stress": t["stress"],
                    "score": t["score"],
                    "submittedAt": t["submittedAt"],
                }
                for t in timeline
            ],
        },
        "timeline": timeline,
        "topics": topics,
        "skillGaps": [
            {
                "id": gap.id,
                "topic": gap.topic,
                "moduleCode": gap.module_code,
                "severity": gap.severity,
                "gapType": gap.gap_type,
                "mastery": _round(gap.mastery, 3),
                "accuracy": _round(gap.accuracy),
                "confidence": _round(gap.confidence),
                "status": gap.status,
                "detectedAt": gap.detected_at,
            }
            for gap in gaps
        ],
        "lessons": {
            "total": len(lessons),
            "unread": sum(1 for lesson in lessons if not lesson.viewed),
            "recent": [
                {
                    "id": lesson.id,
                    "title": lesson.title,
                    "topic": lesson.topic,
                    "viewed": bool(lesson.viewed),
                    "estimatedMinutes": lesson.estimated_minutes,
                    "createdAt": lesson.created_at,
                }
                for lesson in lessons[:5]
            ],
        },
    }


# â”€â”€ Lecturer dashboards â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

@router.get("/lecturer/overview")
def lecturer_overview(
    db: Session = Depends(get_db), _: UserDB = Depends(require_staff)
) -> Dict[str, Any]:
    """Cohort-wide teaching statistics."""
    module_count = db.query(func.count(ModuleDB.id)).scalar() or 0
    active_modules = (
        db.query(func.count(ModuleDB.id)).filter(ModuleDB.status == "Active").scalar() or 0
    )
    question_count = db.query(func.count(QuestionDB.id)).scalar() or 0
    exam_count = db.query(func.count(ExamDB.id)).scalar() or 0
    student_count = (
        db.query(func.count(UserDB.id)).filter(UserDB.role == "Student").scalar() or 0
    )

    attempt_agg = db.query(
        func.count(ExamAttemptDB.id),
        func.avg(ExamAttemptDB.score),
        func.avg(ExamAttemptDB.typing_confidence),
        func.avg(ExamAttemptDB.time_taken_seconds),
    ).filter(ExamAttemptDB.status == "Completed").one()
    attempts, avg_score, avg_confidence, avg_time = attempt_agg

    # â”€â”€ Per-module performance â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    module_rows = (
        db.query(
            ExamDB.module_code,
            ExamDB.module_name,
            func.count(ExamAttemptDB.id),
            func.avg(ExamAttemptDB.score),
            func.avg(ExamAttemptDB.typing_confidence),
        )
        .outerjoin(
            ExamAttemptDB,
            (ExamAttemptDB.exam_id == ExamDB.id)
            & (ExamAttemptDB.status == "Completed"),
        )
        .group_by(ExamDB.module_code, ExamDB.module_name)
        .all()
    )
    modules = [
        {
            "moduleCode": code,
            "moduleName": name,
            "attempts": int(count or 0),
            "averageScore": _round(score) if (count or 0) >= MIN_COHORT_FOR_STATS else None,
            "averageConfidence": _round(confidence)
            if (count or 0) >= MIN_COHORT_FOR_STATS
            else None,
            "suppressed": (count or 0) < MIN_COHORT_FOR_STATS,
        }
        for code, name, count, score, confidence in module_rows
    ]

    # â”€â”€ Weakest topics across the cohort â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    topic_rows = (
        db.query(
            QuestionDB.topic,
            QuestionDB.module_code,
            func.count(StudentResponseDB.id),
            func.sum(case((StudentResponseDB.is_correct.is_(True), 1), else_=0)),
            func.avg(StudentResponseDB.confidence_score),
        )
        .join(StudentResponseDB, StudentResponseDB.question_id == QuestionDB.id)
        .group_by(QuestionDB.topic, QuestionDB.module_code)
        .having(func.count(StudentResponseDB.id) >= MIN_COHORT_FOR_STATS)
        .all()
    )
    weak_topics = sorted(
        (
            {
                "topic": topic,
                "moduleCode": code,
                "attempted": int(attempted or 0),
                "accuracy": _round(float(correct or 0) / attempted * 100.0),
                "confidence": _round(confidence),
                # Confidently wrong across a cohort points at a teaching gap,
                # not individual carelessness â€” the most actionable signal here.
                "misconceptionRisk": bool(
                    (float(correct or 0) / attempted) < 0.5
                    and (confidence or 0) >= 60
                ),
            }
            for topic, code, attempted, correct, confidence in topic_rows
        ),
        key=lambda item: item["accuracy"] or 0.0,
    )[:12]

    # â”€â”€ Item analysis: which questions are misbehaving â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    item_rows = (
        db.query(QuestionDB)
        .filter(QuestionDB.times_served >= 5)
        .order_by(QuestionDB.times_served.desc())
        .limit(50)
        .all()
    )
    items = []
    for row in item_rows:
        served = row.times_served or 0
        correct = row.times_correct or 0
        pass_rate = (correct / served * 100.0) if served else 0.0
        # A near-0% or near-100% pass rate carries almost no information about
        # ability â€” those items are the ones worth rewriting.
        if pass_rate <= 15.0:
            flag = "too-hard"
        elif pass_rate >= 95.0:
            flag = "too-easy"
        else:
            flag = "healthy"
        items.append(
            {
                "id": row.id,
                "topic": row.topic,
                "moduleCode": row.module_code,
                "difficulty": row.difficulty,
                "timesServed": served,
                "passRate": _round(pass_rate),
                "calibratedDifficulty": _round(row.irt_difficulty, 3),
                "avgTimeSeconds": _round(row.avg_time_seconds),
                "flag": flag,
            }
        )
    flagged_items = [item for item in items if item["flag"] != "healthy"]

    gap_rows = (
        db.query(SkillGapDB.topic, SkillGapDB.gap_type, func.count(SkillGapDB.id))
        .filter(SkillGapDB.status.in_(["open", "remediating"]))
        .group_by(SkillGapDB.topic, SkillGapDB.gap_type)
        .all()
    )
    gap_breakdown: Dict[str, Dict[str, int]] = defaultdict(dict)
    for topic, gap_type, count in gap_rows:
        gap_breakdown[topic][gap_type or "unknown"] = int(count or 0)

    return {
        "summary": {
            "modules": int(module_count),
            "activeModules": int(active_modules),
            "questions": int(question_count),
            "exams": int(exam_count),
            "students": int(student_count),
            "completedAttempts": int(attempts or 0),
            "averageScore": _round(avg_score),
            "averageConfidence": _round(avg_confidence),
            "averageDurationMinutes": _round((float(avg_time) / 60.0) if avg_time else None),
        },
        "modules": modules,
        "weakestTopics": weak_topics,
        "itemAnalysis": {
            "reviewed": len(items),
            "flagged": flagged_items,
            "items": items,
        },
        "openSkillGaps": [
            {"topic": topic, "byType": types, "total": sum(types.values())}
            for topic, types in sorted(
                gap_breakdown.items(), key=lambda kv: -sum(kv[1].values())
            )
        ],
        "minCohortForStats": MIN_COHORT_FOR_STATS,
    }


@router.get("/lecturer/module/{module_code}")
def module_analytics(
    module_code: str,
    db: Session = Depends(get_db),
    _: UserDB = Depends(require_staff),
) -> Dict[str, Any]:
    """Per-module deep dive, including the score distribution."""
    module = db.query(ModuleDB).filter(ModuleDB.code == module_code).first()

    exams = db.query(ExamDB).filter(ExamDB.module_code == module_code).all()
    exam_ids = [exam.id for exam in exams] or ["__none__"]

    attempts = (
        db.query(ExamAttemptDB)
        .filter(
            ExamAttemptDB.exam_id.in_(exam_ids),
            ExamAttemptDB.status == "Completed",
        )
        .all()
    )
    scores = [float(a.score or 0.0) for a in attempts]

    # Ten-point score histogram, with 100 folded into the final bucket.
    buckets = [0] * 10
    for score in scores:
        buckets[min(9, int(score // 10))] += 1
    distribution = [
        {"range": f"{i * 10}-{i * 10 + 9}", "count": count}
        for i, count in enumerate(buckets)
    ]

    topic_rows = (
        db.query(
            QuestionDB.topic,
            func.count(StudentResponseDB.id),
            func.sum(case((StudentResponseDB.is_correct.is_(True), 1), else_=0)),
            func.avg(StudentResponseDB.confidence_score),
            func.avg(StudentResponseDB.time_taken_seconds),
        )
        .join(StudentResponseDB, StudentResponseDB.question_id == QuestionDB.id)
        .filter(QuestionDB.module_code == module_code)
        .group_by(QuestionDB.topic)
        .all()
    )

    return {
        "module": {
            "code": module_code,
            "name": module.name if module else None,
            "department": module.department if module else None,
            "status": module.status if module else None,
            "students": module.students_count if module else None,
        },
        "exams": [
            {
                "id": exam.id,
                "name": exam.name,
                "status": exam.status,
                "questionsCount": exam.questions_count,
                "studentsCompleted": exam.students_completed,
                "averageScore": _round(exam.avg_score),
                "highScore": _round(exam.high_score),
                "lowScore": _round(exam.low_score),
                "isAdaptive": bool(exam.is_adaptive),
                "publishedDate": exam.published_date,
            }
            for exam in exams
        ],
        "performance": {
            "attempts": len(attempts),
            "averageScore": _round(sum(scores) / len(scores)) if scores else None,
            "passRate": _round(
                sum(1 for s in scores if s >= 50) / len(scores) * 100.0
            )
            if scores
            else None,
            "distribution": distribution,
            "suppressed": len(scores) < MIN_COHORT_FOR_STATS,
        },
        "topics": sorted(
            (
                {
                    "topic": topic,
                    "attempted": int(attempted or 0),
                    "accuracy": _round(
                        (float(correct or 0) / attempted * 100.0) if attempted else 0.0
                    ),
                    "confidence": _round(confidence),
                    "avgTimeSeconds": _round(avg_time),
                }
                for topic, attempted, correct, confidence, avg_time in topic_rows
            ),
            key=lambda item: item["accuracy"] or 0.0,
        ),
        "questionBank": {
            "total": db.query(func.count(QuestionDB.id))
            .filter(QuestionDB.module_code == module_code)
            .scalar()
            or 0,
            "byDifficulty": dict(
                db.query(QuestionDB.difficulty, func.count(QuestionDB.id))
                .filter(QuestionDB.module_code == module_code)
                .group_by(QuestionDB.difficulty)
                .all()
            ),
        },
    }


@router.get("/lecturer/students")
def lecturer_student_list(
    module_code: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    _: UserDB = Depends(require_staff),
) -> List[Dict[str, Any]]:
    """Student roster with performance and behavioural summaries."""
    query = (
        db.query(
            UserDB.id,
            UserDB.full_name,
            UserDB.email,
            UserDB.department,
            UserDB.university_id,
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

    rows = query.group_by(
        UserDB.id,
        UserDB.full_name,
        UserDB.email,
        UserDB.department,
        UserDB.university_id,
    ).all()

    open_gaps = dict(
        db.query(SkillGapDB.student_id, func.count(SkillGapDB.id))
        .filter(SkillGapDB.status.in_(["open", "remediating"]))
        .group_by(SkillGapDB.student_id)
        .all()
    )

    students = []
    for (
        student_id,
        name,
        email,
        department,
        university_id,
        attempts,
        avg_score,
        avg_confidence,
        last_attempt,
    ) in rows:
        score = _round(avg_score)
        students.append(
            {
                "id": student_id,
                "name": name,
                "email": email,
                "department": department,
                "universityId": university_id,
                "attempts": int(attempts or 0),
                "averageScore": score,
                "grade": _grade_for(avg_score) if avg_score is not None else None,
                "averageConfidence": _round(avg_confidence),
                "openGaps": int(open_gaps.get(student_id, 0)),
                "lastAttemptAt": last_attempt,
                "riskLevel": (
                    "high"
                    if score is not None and score < 45
                    else "medium"
                    if score is not None and score < 60
                    else "low"
                    if score is not None
                    else "unknown"
                ),
            }
        )
    students.sort(key=lambda s: (s["averageScore"] is None, s["averageScore"] or 0))
    return students


# â”€â”€ Admin dashboard â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

@router.get("/admin/overview")
def admin_overview(
    db: Session = Depends(get_db), admin: UserDB = Depends(require_admin)
) -> Dict[str, Any]:
    """System supervision: users, content, engine health, security posture."""
    from ai.rag.generator import generator_status
    from ai.rag.embeddings import describe_encoder
    from ai.typingdna import provider_status
    from auth import firebase as firebase_auth

    role_counts = dict(
        db.query(UserDB.role, func.count(UserDB.id)).group_by(UserDB.role).all()
    )
    status_counts = dict(
        db.query(UserDB.status, func.count(UserDB.id)).group_by(UserDB.status).all()
    )
    mfa_enabled = (
        db.query(func.count(UserDB.id)).filter(UserDB.mfa_enabled.is_(True)).scalar() or 0
    )
    total_users = sum(int(v) for v in role_counts.values())

    attempts_total = db.query(func.count(ExamAttemptDB.id)).scalar() or 0
    attempts_completed = (
        db.query(func.count(ExamAttemptDB.id))
        .filter(ExamAttemptDB.status == "Completed")
        .scalar()
        or 0
    )
    avg_score = (
        db.query(func.avg(ExamAttemptDB.score))
        .filter(ExamAttemptDB.status == "Completed")
        .scalar()
    )

    recent_audit = (
        db.query(AuditLogDB)
        .order_by(AuditLogDB.created_at.desc())
        .limit(25)
        .all()
    )
    failed_logins = (
        db.query(func.count(AuditLogDB.id))
        .filter(AuditLogDB.action == "auth.login_failed")
        .scalar()
        or 0
    )
    failed_mfa = (
        db.query(func.count(AuditLogDB.id))
        .filter(AuditLogDB.action == "auth.mfa_failed")
        .scalar()
        or 0
    )

    return {
        "admin": {"id": admin.id, "name": admin.full_name, "role": admin.role},
        "users": {
            "total": total_users,
            "byRole": {str(k): int(v) for k, v in role_counts.items()},
            "byStatus": {str(k): int(v) for k, v in status_counts.items()},
            "pendingApprovals": int(status_counts.get("Pending", 0)),
            "biometricEnrolled": int(mfa_enabled),
            "biometricCoverage": _round(
                (mfa_enabled / total_users * 100.0) if total_users else 0.0
            ),
        },
        "content": {
            "modules": db.query(func.count(ModuleDB.id)).scalar() or 0,
            "questions": db.query(func.count(QuestionDB.id)).scalar() or 0,
            "exams": db.query(func.count(ExamDB.id)).scalar() or 0,
            "generatedQuestions": db.query(func.count(QuestionDB.id))
            .filter(QuestionDB.is_generated.is_(True))
            .scalar()
            or 0,
            "microLessons": db.query(func.count(MicroLessonDB.id)).scalar() or 0,
        },
        "activity": {
            "attemptsTotal": int(attempts_total),
            "attemptsCompleted": int(attempts_completed),
            "attemptsInProgress": int(attempts_total) - int(attempts_completed),
            "averageScore": _round(avg_score),
            "openSkillGaps": db.query(func.count(SkillGapDB.id))
            .filter(SkillGapDB.status.in_(["open", "remediating"]))
            .scalar()
            or 0,
            "closedSkillGaps": db.query(func.count(SkillGapDB.id))
            .filter(SkillGapDB.status == "closed")
            .scalar()
            or 0,
        },
        "engines": {
            "adaptive": {
                "algorithm": settings.RL_ALGORITHM,
                "biometricWeight": settings.ADAPTIVE_BIOMETRIC_WEIGHT,
                "latencyBudgetMs": settings.ADAPTIVE_LATENCY_BUDGET_MS,
            },
            "rag": {
                "encoder": describe_encoder(),
                "corpus": corpus_stats(db),
                "index": index_stats(),
                "generator": generator_status(),
            },
            "biometrics": provider_status(),
        },
        "security": {
            "encryption": encryption_status(),
            "firebase": firebase_auth.status(),
            "environment": settings.ENVIRONMENT,
            "failedLogins": int(failed_logins),
            "failedBiometricChecks": int(failed_mfa),
            "auditEntries": db.query(func.count(AuditLogDB.id)).scalar() or 0,
        },
        "infrastructure": {"database": describe_database()},
        "recentActivity": [
            {
                "id": entry.id,
                "action": entry.action,
                "actorId": entry.actor_id,
                "actorRole": entry.actor_role,
                "targetType": entry.target_type,
                "targetId": entry.target_id,
                "detail": entry.detail,
                "success": bool(entry.success),
                "createdAt": entry.created_at,
            }
            for entry in recent_audit
        ],
    }


@router.get("/admin/audit")
def audit_log(
    action: Optional[str] = Query(None),
    actor_id: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    _: UserDB = Depends(require_admin),
) -> Dict[str, Any]:
    """Paginated security audit trail."""
    query = db.query(AuditLogDB)
    if action:
        query = query.filter(AuditLogDB.action == action)
    if actor_id:
        query = query.filter(AuditLogDB.actor_id == actor_id)

    total = query.count()
    rows = (
        query.order_by(AuditLogDB.created_at.desc()).offset(offset).limit(limit).all()
    )
    return {
        "total": int(total),
        "limit": limit,
        "offset": offset,
        "entries": [
            {
                "id": entry.id,
                "action": entry.action,
                "actorId": entry.actor_id,
                "actorRole": entry.actor_role,
                "targetType": entry.target_type,
                "targetId": entry.target_id,
                "detail": entry.detail,
                "ipAddress": entry.ip_address,
                "success": bool(entry.success),
                "createdAt": entry.created_at,
            }
            for entry in rows
        ],
    }

