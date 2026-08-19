"""
Micro-lesson API — RAG-powered skill-gap remediation.

Lessons are generated **lazily and cached**: the exam-finish endpoint only
diagnoses gaps, and a lesson is synthesised the first time a student opens it.
That keeps every request inside the latency budget even when a slow LLM
generator is configured, and avoids paying to generate lessons a student never
reads.

    GET  /api/micro-lesson/gap/{gap_id}        → generate-or-fetch for a gap
    GET  /api/micro-lesson/student/{id}        → a student's lesson library
    GET  /api/micro-lesson/{lesson_id}         → one lesson with its practice set
    POST /api/micro-lesson/{lesson_id}/viewed  → mark as read
    POST /api/micro-lesson/{lesson_id}/rate    → helpfulness feedback
    POST /api/micro-lesson/practice/{qid}/answer → grade a practice question
    GET  /api/micro-lesson/topic/{topic}       → ad-hoc lesson for any topic
"""

from __future__ import annotations

import json
import logging
import uuid
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ai.grading import grade_answer
from ai.rag.generator import generate_micro_lesson, generator_status
from ai.rag.retriever import build_gap_query, retrieve
from api.deps import (
    assert_owns_or_staff,
    get_current_user,
    parse_options,
    require_staff,
)
from database.session import get_db
from models.domain import (
    MicroLessonDB,
    ModuleDB,
    PracticeQuestionDB,
    QuestionDB,
    SkillGapDB,
    UserDB,
    timestamp_str,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/micro-lesson", tags=["Micro Lessons"])


class RateRequest(BaseModel):
    rating: int = Field(ge=1, le=5)


class PracticeAnswerRequest(BaseModel):
    answer: str


def _serialise_lesson(
    lesson: MicroLessonDB, practice: Optional[List[PracticeQuestionDB]] = None
) -> Dict[str, Any]:
    """Shape a stored lesson for the API, hiding practice answers."""

    def _load(raw: Optional[str]) -> List[Any]:
        if not raw:
            return []
        try:
            parsed = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            return []
        return parsed if isinstance(parsed, list) else []

    payload: Dict[str, Any] = {
        "id": lesson.id,
        "topic": lesson.topic,
        "moduleCode": lesson.module_code,
        "skillGapId": lesson.skill_gap_id,
        "title": lesson.title,
        "summary": lesson.summary,
        "content": lesson.content,
        "keyPoints": _load(lesson.key_points),
        "workedExample": lesson.worked_example,
        "commonMistakes": _load(lesson.common_mistakes),
        "citations": _load(lesson.citations),
        "generator": lesson.generator,
        "grounded": bool(lesson.grounded),
        "retrievalScore": lesson.retrieval_score,
        "generationMs": lesson.generation_ms,
        "difficulty": lesson.difficulty,
        "estimatedMinutes": lesson.estimated_minutes,
        "viewed": bool(lesson.viewed),
        "viewedAt": lesson.viewed_at,
        "helpfulRating": lesson.helpful_rating,
        "createdAt": lesson.created_at,
    }

    if practice is not None:
        payload["practiceQuestions"] = [
            {
                "id": row.id,
                "text": row.text,
                "type": row.type,
                "options": parse_options(row.options),
                "difficulty": row.difficulty,
                "attempted": bool(row.attempted),
                "answeredCorrectly": row.answered_correctly,
                # correct_answer and explanation are deliberately withheld until
                # the student answers — otherwise practice is pointless.
            }
            for row in practice
        ]
    return payload


def _practice_for(db: Session, lesson_id: str) -> List[PracticeQuestionDB]:
    return (
        db.query(PracticeQuestionDB)
        .filter(PracticeQuestionDB.lesson_id == lesson_id)
        .all()
    )


def _missed_questions_for_gap(db: Session, gap: SkillGapDB) -> List[Dict[str, Any]]:
    """Rehydrate the questions a gap was diagnosed from."""
    try:
        evidence = json.loads(gap.evidence or "{}")
    except (json.JSONDecodeError, TypeError):
        evidence = {}

    ids = [i for i in (evidence.get("missedQuestionIds") or []) if i]
    if not ids:
        return []

    rows = db.query(QuestionDB).filter(QuestionDB.id.in_(ids)).all()
    return [
        {
            "question_id": row.id,
            "question_text": row.text,
            "correct_answer": row.correct_answer,
            "options": parse_options(row.options),
            "explanation": row.explanation,
            "difficulty": row.difficulty,
        }
        for row in rows
    ]


def _build_lesson(
    db: Session,
    *,
    topic: str,
    module_code: Optional[str],
    student_id: Optional[str],
    gap: Optional[SkillGapDB] = None,
) -> MicroLessonDB:
    """Run retrieval + generation and persist the result."""
    module_name = None
    if module_code:
        module = db.query(ModuleDB).filter(ModuleDB.code == module_code).first()
        module_name = module.name if module else None

    missed = _missed_questions_for_gap(db, gap) if gap else []
    query = build_gap_query(
        topic,
        module_name=module_name,
        missed_questions=[m.get("question_text") for m in missed],
        wrong_answers=[m.get("correct_answer") for m in missed],
    )
    retrieval = retrieve(db, query, module_code=module_code, topic=topic)

    gap_summary = None
    if gap:
        try:
            evidence = json.loads(gap.evidence or "{}")
        except (json.JSONDecodeError, TypeError):
            evidence = {}
        gap_summary = (
            f"{gap.gap_type} gap on {gap.topic}: mastery {round(float(gap.mastery or 0) * 100)}%, "
            f"accuracy {evidence.get('accuracy', gap.accuracy)}%, "
            f"behavioural confidence {evidence.get('confidence', gap.confidence)}/100."
        )

    generated = generate_micro_lesson(
        topic=topic,
        retrieval=retrieval,
        module_name=module_name,
        gap_summary=gap_summary,
        missed_questions=missed,
    )

    lesson_id = f"les-{uuid.uuid4().hex[:10]}"
    lesson = MicroLessonDB(
        id=lesson_id,
        student_id=student_id,
        skill_gap_id=gap.id if gap else None,
        module_code=module_code,
        topic=topic,
        title=generated.title,
        summary=generated.summary,
        content=generated.content,
        key_points=json.dumps(generated.key_points),
        worked_example=generated.worked_example,
        common_mistakes=json.dumps(generated.common_mistakes),
        citations=json.dumps(generated.citations),
        generator=generated.generator,
        retrieval_score=generated.retrieval_score,
        grounded=generated.grounded,
        generation_ms=generated.generation_ms,
        difficulty=(gap.severity if gap else "Intermediate"),
        estimated_minutes=generated.estimated_minutes,
        created_at=timestamp_str(),
    )
    db.add(lesson)

    for item in generated.practice_questions:
        db.add(
            PracticeQuestionDB(
                id=f"pq-{uuid.uuid4().hex[:10]}",
                lesson_id=lesson_id,
                topic=topic,
                text=item.get("text") or "",
                type="MCQ" if item.get("options") else "Short Answer",
                options=json.dumps(item.get("options") or []),
                correct_answer=item.get("correct_answer"),
                explanation=item.get("explanation"),
                difficulty="Intermediate",
                created_at=timestamp_str(),
            )
        )

    if gap and gap.status == "open":
        gap.status = "remediating"

    db.commit()
    db.refresh(lesson)
    return lesson


# ── Endpoints ────────────────────────────────────────────────────────────────

@router.get("/gap/{gap_id}")
def lesson_for_gap(
    gap_id: str,
    regenerate: bool = Query(False, description="Force a fresh generation."),
    db: Session = Depends(get_db),
    user: UserDB = Depends(get_current_user),
) -> Dict[str, Any]:
    """Get (or generate) the micro-lesson remediating a diagnosed gap."""
    gap = db.query(SkillGapDB).filter(SkillGapDB.id == gap_id).first()
    if not gap:
        raise HTTPException(status_code=404, detail="Skill gap not found.")
    assert_owns_or_staff(user, gap.student_id)

    if not regenerate:
        cached = (
            db.query(MicroLessonDB)
            .filter(MicroLessonDB.skill_gap_id == gap_id)
            .order_by(MicroLessonDB.created_at.desc())
            .first()
        )
        if cached:
            return {
                "cached": True,
                "lesson": _serialise_lesson(cached, _practice_for(db, cached.id)),
            }

    lesson = _build_lesson(
        db,
        topic=gap.topic,
        module_code=gap.module_code,
        student_id=gap.student_id,
        gap=gap,
    )
    return {
        "cached": False,
        "lesson": _serialise_lesson(lesson, _practice_for(db, lesson.id)),
    }


@router.get("/student/{student_id}")
def student_lessons(
    student_id: str,
    include_viewed: bool = Query(True),
    db: Session = Depends(get_db),
    user: UserDB = Depends(get_current_user),
) -> Dict[str, Any]:
    """A student's lesson library, plus any gaps with no lesson yet."""
    assert_owns_or_staff(user, student_id)

    query = db.query(MicroLessonDB).filter(MicroLessonDB.student_id == student_id)
    if not include_viewed:
        query = query.filter(MicroLessonDB.viewed.is_(False))
    lessons = query.order_by(MicroLessonDB.created_at.desc()).all()

    lesson_gap_ids = {lesson.skill_gap_id for lesson in lessons if lesson.skill_gap_id}
    open_gaps = (
        db.query(SkillGapDB)
        .filter(
            SkillGapDB.student_id == student_id,
            SkillGapDB.status.in_(["open", "remediating"]),
        )
        .order_by(SkillGapDB.mastery)
        .all()
    )

    return {
        "studentId": student_id,
        "lessons": [_serialise_lesson(lesson) for lesson in lessons],
        "pendingGaps": [
            {
                "id": gap.id,
                "topic": gap.topic,
                "moduleCode": gap.module_code,
                "severity": gap.severity,
                "gapType": gap.gap_type,
                "mastery": gap.mastery,
                "accuracy": gap.accuracy,
                "confidence": gap.confidence,
                "detectedAt": gap.detected_at,
                "hasLesson": gap.id in lesson_gap_ids,
            }
            for gap in open_gaps
        ],
        "counts": {
            "total": len(lessons),
            "unread": sum(1 for lesson in lessons if not lesson.viewed),
            "openGaps": len(open_gaps),
        },
        "generator": generator_status(),
    }


@router.get("/lesson/{lesson_id}")
def get_lesson(
    lesson_id: str,
    db: Session = Depends(get_db),
    user: UserDB = Depends(get_current_user),
) -> Dict[str, Any]:
    """One lesson with its practice questions."""
    lesson = db.query(MicroLessonDB).filter(MicroLessonDB.id == lesson_id).first()
    if not lesson:
        raise HTTPException(status_code=404, detail="Lesson not found.")
    if lesson.student_id:
        assert_owns_or_staff(user, lesson.student_id)
    return _serialise_lesson(lesson, _practice_for(db, lesson.id))


@router.post("/lesson/{lesson_id}/viewed")
def mark_viewed(
    lesson_id: str,
    db: Session = Depends(get_db),
    user: UserDB = Depends(get_current_user),
) -> Dict[str, Any]:
    """Mark a lesson as read."""
    lesson = db.query(MicroLessonDB).filter(MicroLessonDB.id == lesson_id).first()
    if not lesson:
        raise HTTPException(status_code=404, detail="Lesson not found.")
    if lesson.student_id:
        assert_owns_or_staff(user, lesson.student_id)

    if not lesson.viewed:
        lesson.viewed = True
        lesson.viewed_at = timestamp_str()
        db.commit()
    return {"id": lesson.id, "viewed": True, "viewedAt": lesson.viewed_at}


@router.post("/lesson/{lesson_id}/rate")
def rate_lesson(
    lesson_id: str,
    payload: RateRequest,
    db: Session = Depends(get_db),
    user: UserDB = Depends(get_current_user),
) -> Dict[str, Any]:
    """Record a 1-5 helpfulness rating."""
    lesson = db.query(MicroLessonDB).filter(MicroLessonDB.id == lesson_id).first()
    if not lesson:
        raise HTTPException(status_code=404, detail="Lesson not found.")
    if lesson.student_id:
        assert_owns_or_staff(user, lesson.student_id)

    lesson.helpful_rating = payload.rating
    db.commit()
    return {"id": lesson.id, "helpfulRating": lesson.helpful_rating}


@router.post("/practice/{question_id}/answer")
def answer_practice(
    question_id: str,
    payload: PracticeAnswerRequest,
    db: Session = Depends(get_db),
    user: UserDB = Depends(get_current_user),
) -> Dict[str, Any]:
    """Grade a practice question and, if the set is complete, close the gap."""
    question = (
        db.query(PracticeQuestionDB)
        .filter(PracticeQuestionDB.id == question_id)
        .first()
    )
    if not question:
        raise HTTPException(status_code=404, detail="Practice question not found.")

    lesson = (
        db.query(MicroLessonDB).filter(MicroLessonDB.id == question.lesson_id).first()
    )
    if lesson and lesson.student_id:
        assert_owns_or_staff(user, lesson.student_id)

    grade = grade_answer(
        student_answer=payload.answer,
        correct_answer=question.correct_answer,
        question_type=question.type,
        marks=1.0,
        options=parse_options(question.options),
    )

    question.attempted = True
    question.answered_correctly = grade.is_correct

    # Close the gap once every practice question has been answered correctly —
    # the remediation loop's actual completion condition.
    gap_closed = False
    if lesson and lesson.skill_gap_id:
        siblings = _practice_for(db, lesson.id)
        if siblings and all(
            (row.answered_correctly is True)
            or (row.id == question.id and grade.is_correct)
            for row in siblings
        ):
            gap = (
                db.query(SkillGapDB)
                .filter(SkillGapDB.id == lesson.skill_gap_id)
                .first()
            )
            if gap and gap.status != "closed":
                gap.status = "closed"
                gap.closed_at = timestamp_str()
                gap_closed = True

    db.commit()

    return {
        "questionId": question.id,
        "isCorrect": grade.is_correct,
        "correctAnswer": question.correct_answer,
        "explanation": question.explanation,
        "feedback": grade.feedback,
        "gapClosed": gap_closed,
    }


@router.get("/topic/{topic}")
def lesson_for_topic(
    topic: str,
    module_code: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    user: UserDB = Depends(get_current_user),
) -> Dict[str, Any]:
    """Ad-hoc lesson for any topic, independent of a diagnosed gap.

    Lets a student revise proactively rather than only after failing something.
    """
    cleaned = (topic or "").strip()
    if not cleaned:
        raise HTTPException(status_code=400, detail="A topic is required.")

    cached = (
        db.query(MicroLessonDB)
        .filter(
            MicroLessonDB.student_id == user.id,
            MicroLessonDB.topic == cleaned,
            MicroLessonDB.skill_gap_id.is_(None),
        )
        .order_by(MicroLessonDB.created_at.desc())
        .first()
    )
    if cached:
        return {
            "cached": True,
            "lesson": _serialise_lesson(cached, _practice_for(db, cached.id)),
        }

    lesson = _build_lesson(
        db, topic=cleaned, module_code=module_code, student_id=user.id
    )
    return {
        "cached": False,
        "lesson": _serialise_lesson(lesson, _practice_for(db, lesson.id)),
    }


@router.get("/status/generator")
def get_generator_status(
    _: UserDB = Depends(require_staff),
) -> Dict[str, Any]:
    """Which generator is active — surfaced on the admin panel."""
    return generator_status()
