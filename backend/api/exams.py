"""
Exam management API.

Reads require authentication; creation, update and deletion require staff.
Adaptive parameters (``min_questions``, ``max_questions``, ``target_precision``)
are settable here, since they govern how the adaptive engine paces the exam.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field
import uuid

from api.deps import get_current_user, record_audit, require_staff
from database.session import get_db
from models.domain import (
    ExamAssignmentDB,
    ExamAttemptDB,
    ExamDB,
    ModuleDB,
    QuestionDB,
    UserDB,
    timestamp_str,
    today_str,
)

router = APIRouter(prefix="/api/exams", tags=["Exams"])


class ExamCreate(BaseModel):
    name: str = Field(min_length=3, max_length=160)
    module_code: str = Field(min_length=2, max_length=20)
    module_name: Optional[str] = None
    questions_count: int = Field(10, ge=1, le=200)
    duration: str = "60 mins"
    total_marks: int = Field(100, ge=1)
    passing_marks: int = Field(50, ge=0, le=100)
    is_adaptive: Optional[bool] = True
    min_questions: int = Field(5, ge=1, le=200)
    max_questions: int = Field(20, ge=1, le=200)
    target_precision: float = Field(0.35, gt=0.0, le=1.5)
    assign_all_students: bool = True


class ExamUpdate(BaseModel):
    name: Optional[str] = None
    duration: Optional[str] = None
    passing_marks: Optional[int] = Field(None, ge=0, le=100)
    status: Optional[str] = Field(None, pattern="^(Upcoming|Active|Completed|Archived)$")
    is_adaptive: Optional[bool] = None
    min_questions: Optional[int] = Field(None, ge=1, le=200)
    max_questions: Optional[int] = Field(None, ge=1, le=200)
    target_precision: Optional[float] = Field(None, gt=0.0, le=1.5)


@router.get("/")
def get_exams(
    module_code: Optional[str] = None,
    db: Session = Depends(get_db),
    _: UserDB = Depends(get_current_user),
):
    query = db.query(ExamDB)
    if module_code:
        query = query.filter(ExamDB.module_code == module_code)
    exams = query.all()
    return [{
        "id": e.id,
        "name": e.name,
        "module": f"{e.module_name} ({e.module_code})",
        "moduleCode": e.module_code,
        "questions": e.questions_count,
        "duration": e.duration,
        "totalMarks": e.total_marks,
        "passingMarks": e.passing_marks,
        "studentsAssigned": e.students_assigned,
        "studentsCompleted": e.students_completed,
        "avgScore": e.avg_score,
        "highScore": e.high_score,
        "lowScore": e.low_score,
        "status": e.status,
        "isAdaptive": bool(e.is_adaptive),
        "minQuestions": e.min_questions,
        "maxQuestions": e.max_questions,
        "targetPrecision": e.target_precision,
        "publishedDate": e.published_date
    } for e in exams]


@router.post("/", status_code=status.HTTP_201_CREATED)
def create_exam(
    data: ExamCreate,
    db: Session = Depends(get_db),
    user: UserDB = Depends(require_staff),
) -> Dict[str, Any]:
    """Publish an exam and assign it to students."""
    module = db.query(ModuleDB).filter(ModuleDB.code == data.module_code).first()

    available = (
        db.query(func.count(QuestionDB.id))
        .filter(QuestionDB.module_code == data.module_code)
        .scalar()
        or 0
    )
    if available == 0:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Module {data.module_code} has no questions. Add questions before "
                f"publishing an exam."
            ),
        )
    if data.min_questions > data.max_questions:
        raise HTTPException(
            status_code=400, detail="min_questions cannot exceed max_questions."
        )
    if data.min_questions > available:
        raise HTTPException(
            status_code=409,
            detail=(
                f"min_questions ({data.min_questions}) exceeds the {available} "
                f"question(s) available for {data.module_code}."
            ),
        )

    # Cap the adaptive ceiling at the real bank size so the stopping rule cannot
    # wait for items that do not exist.
    max_questions = min(data.max_questions, available)

    exam_id = f"exam-{uuid.uuid4().hex[:8]}"
    exam = ExamDB(
        id=exam_id,
        module_id=module.id if module else None,
        module_code=data.module_code.upper(),
        module_name=data.module_name or (module.name if module else data.module_code),
        name=data.name.strip(),
        questions_count=min(data.questions_count, available),
        duration=data.duration,
        total_marks=data.total_marks,
        passing_marks=data.passing_marks,
        students_completed=0,
        avg_score=0.0,
        status="Active",
        published_date=today_str(),
        is_adaptive=bool(data.is_adaptive),
        min_questions=data.min_questions,
        max_questions=max_questions,
        target_precision=data.target_precision,
        created_by=user.id,
    )
    db.add(exam)
    db.flush()

    assigned = 0
    if data.assign_all_students:
        students = db.query(UserDB).filter(
            UserDB.role == "Student", UserDB.status == "Approved"
        ).all()
        for student in students:
            db.add(
                ExamAssignmentDB(
                    id=f"asn-{uuid.uuid4().hex[:10]}",
                    exam_id=exam.id,
                    student_id=student.id,
                    assigned_at=timestamp_str(),
                    status="Assigned",
                )
            )
            assigned += 1
    # Derived from real assignments rather than the hardcoded 120 the original used.
    exam.students_assigned = assigned

    record_audit(
        db,
        action="exam.create",
        actor=user,
        target_type="exam",
        target_id=exam.id,
        detail=f"module={exam.module_code} assigned={assigned}",
    )
    db.commit()
    db.refresh(exam)

    return {
        "message": "Exam published successfully",
        "exam_id": exam.id,
        "studentsAssigned": assigned,
        "questionsAvailable": int(available),
        "maxQuestions": exam.max_questions,
    }


@router.patch("/{exam_id}")
def update_exam(
    exam_id: str,
    data: ExamUpdate,
    db: Session = Depends(get_db),
    user: UserDB = Depends(require_staff),
) -> Dict[str, Any]:
    """Update exam metadata or adaptive parameters."""
    exam = db.query(ExamDB).filter(ExamDB.id == exam_id).first()
    if not exam:
        raise HTTPException(status_code=404, detail="Exam not found")

    for field in (
        "name",
        "duration",
        "passing_marks",
        "status",
        "is_adaptive",
        "min_questions",
        "max_questions",
        "target_precision",
    ):
        value = getattr(data, field)
        if value is not None:
            setattr(exam, field, value)

    if (exam.min_questions or 0) > (exam.max_questions or 0):
        raise HTTPException(
            status_code=400, detail="min_questions cannot exceed max_questions."
        )

    record_audit(
        db, action="exam.update", actor=user, target_type="exam", target_id=exam.id
    )
    db.commit()
    return {"message": "Exam updated successfully", "id": exam.id}


@router.delete("/{exam_id}")
def delete_exam(
    exam_id: str,
    db: Session = Depends(get_db),
    user: UserDB = Depends(require_staff),
) -> Dict[str, Any]:
    """Delete an exam, or archive it when attempts exist."""
    exam = db.query(ExamDB).filter(ExamDB.id == exam_id).first()
    if not exam:
        raise HTTPException(status_code=404, detail="Exam not found")

    attempts = (
        db.query(func.count(ExamAttemptDB.id))
        .filter(ExamAttemptDB.exam_id == exam_id)
        .scalar()
        or 0
    )
    if attempts:
        # Cascading the delete would erase students' graded results along with
        # the exam. Archive instead: it disappears from active lists, and the
        # academic record survives.
        exam.status = "Archived"
        record_audit(
            db,
            action="exam.archive",
            actor=user,
            target_type="exam",
            target_id=exam_id,
            detail=f"attempts={attempts}",
        )
        db.commit()
        return {
            "message": (
                f"This exam has {attempts} recorded attempt(s), so it was archived "
                f"rather than deleted to preserve student results."
            ),
            "id": exam_id,
            "archived": True,
        }

    db.delete(exam)
    record_audit(
        db, action="exam.delete", actor=user, target_type="exam", target_id=exam_id
    )
    db.commit()
    return {"message": "Exam deleted successfully", "id": exam_id, "archived": False}
