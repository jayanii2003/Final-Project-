"""
Question bank API.

Reads require authentication; writes require staff. Answers and explanations are
included only for staff callers — a student listing the question bank must not be
able to read the answer key, which the original unauthenticated endpoint made
trivial.

Creating or updating a question re-indexes it into the RAG corpus, so a newly
written explanation becomes available to the recommendation engine immediately.
"""

from __future__ import annotations

import json
import uuid
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func
from sqlalchemy.orm import Session

from ai.rag.ingest import ingest_question
from ai.rag.vector_store import invalidate_index
from api.deps import get_current_user, parse_options, record_audit, require_staff
from auth.security import ROLE_ADMIN, ROLE_LECTURER, role_in
from database.session import get_db
from models.domain import ModuleDB, QuestionDB, UserDB, today_str

router = APIRouter(prefix="/api/questions", tags=["Questions"])

VALID_DIFFICULTIES = {"Beginner", "Intermediate", "Advanced"}


class QuestionCreate(BaseModel):
    module_code: str = Field(min_length=2, max_length=20)
    module_name: Optional[str] = None
    topic: str = Field(min_length=1, max_length=120)
    difficulty: str
    type: str = "MCQ"
    marks: int = Field(5, ge=1, le=100)
    text: str = Field(min_length=5)
    options: Optional[Any] = None          # list[str] or legacy JSON/pipe string
    correct_answer: Optional[str] = None
    explanation: Optional[str] = None
    tags: Optional[str] = None

    @field_validator("difficulty")
    @classmethod
    def _check_difficulty(cls, value: str) -> str:
        cleaned = (value or "").strip().capitalize()
        if cleaned not in VALID_DIFFICULTIES:
            raise ValueError(
                f"difficulty must be one of {', '.join(sorted(VALID_DIFFICULTIES))}"
            )
        return cleaned


class QuestionUpdate(BaseModel):
    topic: Optional[str] = None
    difficulty: Optional[str] = None
    type: Optional[str] = None
    marks: Optional[int] = Field(None, ge=1, le=100)
    text: Optional[str] = None
    options: Optional[Any] = None
    correct_answer: Optional[str] = None
    explanation: Optional[str] = None
    tags: Optional[str] = None


def _encode_options(options: Any) -> Optional[str]:
    """Normalise an options payload to a JSON list string."""
    if options is None:
        return None
    if isinstance(options, list):
        cleaned = [str(o).strip() for o in options if str(o).strip()]
        return json.dumps(cleaned) if cleaned else None
    return json.dumps(parse_options(str(options))) or None


def _validate_mcq(
    question_type: str, options: Optional[str], answer: Optional[str]
) -> None:
    """An MCQ whose answer is not among its options is unanswerable."""
    if "choice" not in question_type.lower() and question_type.upper() != "MCQ":
        return
    choices = parse_options(options)
    if not choices:
        raise HTTPException(
            status_code=400, detail="A multiple-choice question needs an options list."
        )
    if not answer:
        raise HTTPException(
            status_code=400, detail="A multiple-choice question needs a correct answer."
        )
    if not any(choice.strip().casefold() == answer.strip().casefold() for choice in choices):
        raise HTTPException(
            status_code=400,
            detail="The correct answer must exactly match one of the options.",
        )


def _serialise(question: QuestionDB, *, include_answers: bool) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "id": question.id,
        "moduleCode": question.module_code,
        "moduleName": question.module_name,
        "topic": question.topic,
        "difficulty": question.difficulty,
        "type": question.type,
        "marks": question.marks,
        "text": question.text,
        "options": parse_options(question.options),
        "tags": question.tags,
        "createdDate": question.created_date,
        "timesServed": question.times_served or 0,
        "isGenerated": bool(question.is_generated),
    }
    if include_answers:
        served = question.times_served or 0
        payload.update(
            {
                "correctAnswer": question.correct_answer,
                "explanation": question.explanation,
                "timesCorrect": question.times_correct or 0,
                "passRate": (
                    round((question.times_correct or 0) / served * 100.0, 1)
                    if served
                    else None
                ),
                "calibratedDifficulty": question.irt_difficulty,
                "avgTimeSeconds": question.avg_time_seconds,
            }
        )
    return payload


@router.get("/")
def get_questions(
    module_code: Optional[str] = Query(None),
    topic: Optional[str] = Query(None),
    difficulty: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    limit: int = Query(200, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    user: UserDB = Depends(get_current_user),
) -> Dict[str, Any]:
    """List questions. Answers are returned to staff only."""
    query = db.query(QuestionDB)
    if module_code:
        query = query.filter(QuestionDB.module_code == module_code)
    if topic:
        query = query.filter(QuestionDB.topic == topic)
    if difficulty:
        query = query.filter(QuestionDB.difficulty == difficulty.capitalize())
    if search:
        query = query.filter(QuestionDB.text.ilike(f"%{search.strip()}%"))

    include_answers = role_in(user.role, (ROLE_LECTURER, ROLE_ADMIN))
    total = query.count()
    rows = query.order_by(QuestionDB.created_date.desc()).offset(offset).limit(limit).all()

    return {
        "total": int(total),
        "limit": limit,
        "offset": offset,
        "includesAnswers": include_answers,
        "questions": [_serialise(row, include_answers=include_answers) for row in rows],
    }


@router.get("/topics")
def list_topics(
    module_code: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    _: UserDB = Depends(get_current_user),
) -> List[Dict[str, Any]]:
    """Distinct topics with question counts — drives topic pickers."""
    query = db.query(
        QuestionDB.topic, QuestionDB.module_code, func.count(QuestionDB.id)
    )
    if module_code:
        query = query.filter(QuestionDB.module_code == module_code)
    rows = query.group_by(QuestionDB.topic, QuestionDB.module_code).all()
    return [
        {"topic": topic, "moduleCode": code, "questionCount": int(count or 0)}
        for topic, code, count in rows
    ]


@router.post("/", status_code=status.HTTP_201_CREATED)
def create_question(
    data: QuestionCreate,
    db: Session = Depends(get_db),
    user: UserDB = Depends(require_staff),
) -> Dict[str, Any]:
    """Create a question and index it for retrieval."""
    options = _encode_options(data.options)
    _validate_mcq(data.type, options, data.correct_answer)

    module = db.query(ModuleDB).filter(ModuleDB.code == data.module_code).first()
    module_name = data.module_name or (module.name if module else data.module_code)

    question = QuestionDB(
        id=f"Q{uuid.uuid4().hex[:6].upper()}",
        module_code=data.module_code.upper(),
        module_name=module_name,
        topic=data.topic.strip(),
        difficulty=data.difficulty,
        type=data.type,
        marks=data.marks,
        text=data.text.strip(),
        options=options,
        correct_answer=data.correct_answer,
        explanation=data.explanation,
        tags=data.tags,
        created_date=today_str(),
    )
    db.add(question)
    db.flush()

    chunks = ingest_question(db, question)
    record_audit(
        db,
        action="question.create",
        actor=user,
        target_type="question",
        target_id=question.id,
        detail=f"module={question.module_code} topic={question.topic}",
    )
    db.commit()
    if chunks:
        invalidate_index()

    return {
        "message": "Question created.",
        "question_id": question.id,
        "corpusChunks": chunks,
        "question": _serialise(question, include_answers=True),
    }


@router.post("/bulk", status_code=status.HTTP_201_CREATED)
def create_questions_bulk(
    items: List[QuestionCreate],
    db: Session = Depends(get_db),
    user: UserDB = Depends(require_staff),
) -> Dict[str, Any]:
    """Create many questions at once, reporting per-item failures.

    Valid rows are committed even when others fail, so one malformed entry in an
    import does not discard the whole batch.
    """
    if not items:
        raise HTTPException(status_code=400, detail="No questions supplied.")
    if len(items) > 500:
        raise HTTPException(status_code=400, detail="At most 500 questions per request.")

    created: List[str] = []
    errors: List[Dict[str, Any]] = []
    chunks_total = 0

    for index, data in enumerate(items):
        try:
            options = _encode_options(data.options)
            _validate_mcq(data.type, options, data.correct_answer)
            module = db.query(ModuleDB).filter(ModuleDB.code == data.module_code).first()
            question = QuestionDB(
                id=f"Q{uuid.uuid4().hex[:6].upper()}",
                module_code=data.module_code.upper(),
                module_name=data.module_name
                or (module.name if module else data.module_code),
                topic=data.topic.strip(),
                difficulty=data.difficulty,
                type=data.type,
                marks=data.marks,
                text=data.text.strip(),
                options=options,
                correct_answer=data.correct_answer,
                explanation=data.explanation,
                tags=data.tags,
                created_date=today_str(),
            )
            db.add(question)
            db.flush()
            chunks_total += ingest_question(db, question)
            created.append(question.id)
        except HTTPException as exc:
            errors.append({"index": index, "detail": exc.detail})
        except Exception as exc:  # noqa: BLE001
            errors.append({"index": index, "detail": str(exc)})

    record_audit(
        db,
        action="question.bulk_create",
        actor=user,
        target_type="question",
        detail=f"created={len(created)} failed={len(errors)}",
        success=not errors,
    )
    db.commit()
    if chunks_total:
        invalidate_index()

    return {
        "created": len(created),
        "failed": len(errors),
        "questionIds": created,
        "corpusChunks": chunks_total,
        "errors": errors,
    }


@router.get("/{question_id}")
def get_question(
    question_id: str,
    db: Session = Depends(get_db),
    user: UserDB = Depends(get_current_user),
) -> Dict[str, Any]:
    """One question."""
    question = db.query(QuestionDB).filter(QuestionDB.id == question_id).first()
    if not question:
        raise HTTPException(status_code=404, detail="Question not found.")
    return _serialise(
        question, include_answers=role_in(user.role, (ROLE_LECTURER, ROLE_ADMIN))
    )


@router.put("/{question_id}")
def update_question(
    question_id: str,
    data: QuestionUpdate,
    db: Session = Depends(get_db),
    user: UserDB = Depends(require_staff),
) -> Dict[str, Any]:
    """Update a question and re-index it."""
    question = db.query(QuestionDB).filter(QuestionDB.id == question_id).first()
    if not question:
        raise HTTPException(status_code=404, detail="Question not found.")

    if data.topic is not None:
        question.topic = data.topic.strip()
    if data.difficulty is not None:
        cleaned = data.difficulty.strip().capitalize()
        if cleaned not in VALID_DIFFICULTIES:
            raise HTTPException(status_code=400, detail="Invalid difficulty.")
        question.difficulty = cleaned
        # The author changed the tier, so the learned calibration no longer
        # reflects the item's intent — reset it and let exposure re-derive it.
        question.irt_difficulty = None
    if data.type is not None:
        question.type = data.type
    if data.marks is not None:
        question.marks = data.marks
    if data.text is not None:
        question.text = data.text.strip()
    if data.options is not None:
        question.options = _encode_options(data.options)
    if data.correct_answer is not None:
        question.correct_answer = data.correct_answer
    if data.explanation is not None:
        question.explanation = data.explanation
    if data.tags is not None:
        question.tags = data.tags

    _validate_mcq(question.type or "MCQ", question.options, question.correct_answer)

    chunks = ingest_question(db, question)
    record_audit(
        db,
        action="question.update",
        actor=user,
        target_type="question",
        target_id=question.id,
    )
    db.commit()
    invalidate_index()

    return {
        "message": "Question updated.",
        "corpusChunks": chunks,
        "question": _serialise(question, include_answers=True),
    }


@router.delete("/{question_id}")
def delete_question(
    question_id: str,
    db: Session = Depends(get_db),
    user: UserDB = Depends(require_staff),
) -> Dict[str, Any]:
    """Delete a question and its corpus chunks."""
    question = db.query(QuestionDB).filter(QuestionDB.id == question_id).first()
    if not question:
        raise HTTPException(status_code=404, detail="Question not found.")

    from models.domain import KnowledgeChunkDB, StudentResponseDB

    answered = (
        db.query(func.count(StudentResponseDB.id))
        .filter(StudentResponseDB.question_id == question_id)
        .scalar()
        or 0
    )
    if answered:
        # Deleting it would orphan graded responses and silently change past
        # scores; archiving preserves the academic record.
        raise HTTPException(
            status_code=409,
            detail=(
                f"This question has {answered} recorded answer(s) and cannot be "
                f"deleted. Edit it instead, or archive its exam."
            ),
        )

    db.query(KnowledgeChunkDB).filter(
        KnowledgeChunkDB.source_type == "question",
        KnowledgeChunkDB.source_id == question_id,
    ).delete(synchronize_session=False)

    db.delete(question)
    record_audit(
        db,
        action="question.delete",
        actor=user,
        target_type="question",
        target_id=question_id,
    )
    db.commit()
    invalidate_index()
    return {"message": "Question deleted.", "id": question_id}
